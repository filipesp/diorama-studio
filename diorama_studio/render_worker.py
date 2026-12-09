# =====================================================================
#  Diorama Studio - render seguro em segundo plano.
#  Rodado pelo botão "Renderizar vídeo (seguro)" num Blender separado (-b):
#    blender -b copia.blend -S CENA --python render_worker.py -- PASTA BASE
#  - renderiza quadro a quadro em PNG (pula os que já estão prontos e bons:
#    se você cancelar e mandar de novo, ele continua de onde parou);
#  - se um quadro sair preto, refaz (até 3 vezes);
#  - no fim junta os PNGs + a faixa de som num MP4 em BASE.
#  O andamento vai para PASTA/progresso.txt (o painel lê esse arquivo).
#  V7.9: a pasta guarda uma "assinatura" da cena (versão, resolução, quadros,
#  objetos, compositor). Se você renderizar uma cena DIFERENTE na mesma pasta,
#  os quadros velhos vão para uma subpasta antigos_<data> em vez de serem
#  misturados no vídeo novo.
# =====================================================================
import bpy
import os
import sys
import time
import glob
import traceback

args = sys.argv[sys.argv.index("--") + 1:]
PASTA, BASE = args[0], args[1]
cena = bpy.context.scene
quadros = list(range(cena.frame_start, cena.frame_end + 1))
LARG = int(cena.render.resolution_x * cena.render.resolution_percentage / 100)
ALT = int(cena.render.resolution_y * cena.render.resolution_percentage / 100)


def assinatura():
    import hashlib
    r = cena.render
    partes = [cena.name, r.resolution_x, r.resolution_y, r.resolution_percentage,
              cena.frame_start, cena.frame_end, r.engine, getattr(r, "use_freestyle", None),
              len(cena.objects), sorted(o.name for o in cena.objects)[:400],
              [vl.name for vl in cena.view_layers]]
    tree = getattr(cena, "compositing_node_group", None)
    if tree is not None:
        partes.append(sorted(n.bl_idname for n in tree.nodes))
    return hashlib.sha1(repr(partes).encode("utf-8")).hexdigest()


ARQ_ASSIN = os.path.join(PASTA, "assinatura.txt")
if len(args) > 2 and args[2] == "ASSINAR":            # só grava a assinatura (recuperação manual)
    open(ARQ_ASSIN, "w").write(assinatura())
    raise SystemExit(0)


def separa_quadros_velhos():
    """Quadros de outra cena (ou de versão sem assinatura) vão para antigos_<data>."""
    velhos = glob.glob(os.path.join(PASTA, "q_*.png"))
    atual = assinatura()
    salva = open(ARQ_ASSIN).read().strip() if os.path.exists(ARQ_ASSIN) else None
    if velhos and salva != atual:
        destino = os.path.join(PASTA, time.strftime("antigos_%Y%m%d_%H%M%S"))
        os.makedirs(destino, exist_ok=True)
        for v in velhos:
            os.replace(v, os.path.join(destino, os.path.basename(v)))
    open(ARQ_ASSIN, "w").write(atual)


separa_quadros_velhos()
log = open(os.path.join(PASTA, "progresso.txt"), "w", encoding="utf-8", buffering=1)


def escreve(txt):
    log.write(txt + "\n")
    print("[DIORAMA]", txt, flush=True)


def quadro_preto(arq):
    """True se o quadro está preto OU não tem o tamanho certo (aí é refeito)."""
    import numpy as np
    im = bpy.data.images.load(arq, check_existing=False)
    try:
        if tuple(im.size) != (LARG, ALT):
            return True
        px = np.empty(len(im.pixels), dtype=np.float32)
        im.pixels.foreach_get(px)
        return float(px.reshape(-1, 4)[::97, :3].mean()) < 0.03
    finally:
        bpy.data.images.remove(im)


def faixas():
    se = cena.sequence_editor or cena.sequence_editor_create()
    f = getattr(se, "strips", None)
    return f if f is not None else se.sequences


try:
    r = cena.render
    ims = r.image_settings
    antigo = (getattr(ims, "media_type", None), ims.file_format)
    try:
        ims.media_type = 'IMAGE'
    except Exception:
        pass
    ims.file_format = 'PNG'
    refeitos = 0
    t0 = time.time()
    for i, f in enumerate(quadros, 1):
        arq = os.path.join(PASTA, "q_%04d.png" % f)
        if os.path.exists(arq) and not quadro_preto(arq):
            escreve("QUADRO %d %d" % (i, len(quadros)))
            continue
        cena.frame_set(f)
        r.filepath = arq
        for tentativa in range(4):
            bpy.ops.render.render(write_still=True)
            if not quadro_preto(arq):
                break
            refeitos += 1
            escreve("REFAZ %d" % f)
        escreve("QUADRO %d %d" % (i, len(quadros)))
    # 2ª passada: quadros corrompidos pela placa de vídeo (chuvisco, laranja, cores
    # trocadas) não são pretos, mas ficam muito diferentes dos DOIS vizinhos enquanto os
    # vizinhos se parecem entre si. Esses são renderizados de novo; se o novo sair igual
    # ao antigo, era um efeito de verdade (relâmpago) e fica como está.
    import numpy as np

    def miniatura(arq):
        im = bpy.data.images.load(arq, check_existing=False)
        try:
            w, h = im.size
            px = np.empty(len(im.pixels), dtype=np.float32)
            im.pixels.foreach_get(px)
            return px.reshape(h, w, 4)[::8, ::8, :3].copy()
        finally:
            bpy.data.images.remove(im)

    def dif(a, b):
        if a.shape != b.shape:
            return 0.0                                        # nunca deixa a conferência quebrar
        return float(np.abs(a - b).mean())

    escreve("CONFERINDO")
    arqs = {f: os.path.join(PASTA, "q_%04d.png" % f) for f in quadros}
    suspeitos = []
    try:
        mini = {f: miniatura(arqs[f]) for f in quadros}
        n = len(quadros)
        for k, f in enumerate(quadros):
            a, b = quadros[(k - 1) % n], quadros[(k + 1) % n]     # o vídeo é um loop
            base_viz = dif(mini[a], mini[b])
            if min(dif(mini[f], mini[a]), dif(mini[f], mini[b])) > 2.0 * base_viz + 0.03:
                suspeitos.append(f)
    except Exception as exc:                                  # conferência é extra: se falhar, monta assim mesmo
        traceback.print_exc()
        escreve("AVISO frame check skipped: " + str(exc))
        suspeitos = []
    for f in suspeitos:
        cena.frame_set(f)
        novo = os.path.join(PASTA, "novo_%04d.png" % f)
        r.filepath = novo
        for tentativa in range(3):
            bpy.ops.render.render(write_still=True)
            m_novo = miniatura(novo)
            if dif(m_novo, mini[f]) < 0.02:
                break                                         # igual ao antigo: era de verdade
            k = quadros.index(f)
            a, b = quadros[(k - 1) % n], quadros[(k + 1) % n]
            if min(dif(m_novo, mini[a]), dif(m_novo, mini[b])) <= 2.0 * dif(mini[a], mini[b]) + 0.03:
                os.replace(novo, arqs[f])                     # o novo combina com os vizinhos: troca
                mini[f] = m_novo
                refeitos += 1
                escreve("CORRIGIDO %d" % f)
                break
        if os.path.exists(novo):
            os.remove(novo)
    escreve("MONTANDO")
    if antigo[0]:
        try:
            ims.media_type = antigo[0]
        except Exception:
            pass
    ims.file_format = antigo[1] if antigo[1] != 'PNG' else 'FFMPEG'
    r.filepath = BASE
    st = faixas().new_image("Quadros diorama", os.path.join(PASTA, "q_%04d.png" % quadros[0]), 2, quadros[0])
    for f in quadros[1:]:
        st.elements.append("q_%04d.png" % f)
    r.use_sequencer = True
    inicio = time.time()
    bpy.ops.render.render(animation=True)
    novos = [p for p in glob.glob(BASE + "*.mp4") if os.path.getmtime(p) >= inicio - 1]
    video = max(novos, key=os.path.getmtime) if novos else BASE
    escreve("FIM %d %d %s" % (refeitos, int(time.time() - t0), video))
except Exception as exc:
    traceback.print_exc()
    escreve("ERRO " + str(exc))
finally:
    log.close()
